"""Daily at 04:00 Berlin: silver and gold for the service day that just ended, with dbt.

The run's data interval is [day 04:00, next day 04:00) in Europe/Berlin, and its logical
date is the service day itself, so a backfill of 10 to 12 Dec rebuilds exactly those days.

1. ``bronze_ready`` waits (reschedule mode, no worker slot held) until the bronze asset
   has an event from after the service day's last trains (02:00 Berlin).
2. ``dbt`` is the dbt project rendered by Cosmos: one task per model, seed and snapshot,
   each running ``dbt build`` (the node and its tests), in dependency order. A failed
   test stops everything downstream of it (quality gate).
3. ``publish_gold`` emits the gold asset event with the service day; it starts the
   quality DAG.

Normal runs are incremental (since the last run). Backfill runs pass
``backfill_from/backfill_to`` = the service day, which reloads that day into gold
(Segment 10). Must finish within 3 hours of being queued (07:00 Berlin): a deadline
alert posts to Slack when it does not.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any

import pendulum
from airflow.providers.slack.notifications.slack_webhook import SlackWebhookNotifier
from airflow.sdk import (
    Asset,
    AsyncCallback,
    CronDataIntervalTimetable,
    DeadlineAlert,
    DeadlineReference,
    PokeReturnValue,
    dag,
    task,
)
from cosmos import DbtTaskGroup, ExecutionConfig, ProfileConfig, ProjectConfig, RenderConfig
from cosmos.constants import InvocationMode, LoadMode, TestBehavior
from cosmos.profiles import DatabricksTokenProfileMapping
from include.rpde.settings import (
    BERLIN,
    BRONZE,
    CATALOG,
    DATABRICKS_CONN_ID,
    DATABRICKS_POOL,
    DBT_EXECUTABLE,
    DBT_PROJECT,
    DEFAULT_ARGS,
    FAILURE_TEXT,
    GOLD,
    RPDE_ENV,
    SLACK_CONN_ID,
    slack_alert,
)

# The last trains of a service day arrive by about 01:30, so bronze must have loaded
# after 02:00 Berlin, two hours before the interval ends at 04:00.
BRONZE_READY_BEFORE_END = timedelta(hours=2)
# Only backfill runs reload a fixed day; scheduled and manual runs stay incremental.
BACKFILL_DAY = (
    "{{ data_interval_start.in_timezone('Europe/Berlin').strftime('%Y-%m-%d')"
    " if dag_run.run_type == 'backfill' else '' }}"
)


@dag(
    dag_id="rpde_daily",
    schedule=CronDataIntervalTimetable("0 4 * * *", timezone=BERLIN),
    start_date=pendulum.datetime(2026, 12, 1, tz=BERLIN),
    # The incremental models load everything new since their last run, so one run after a
    # gap catches up all missed days. Re-processing a past day is an explicit backfill.
    catchup=False,
    max_active_runs=1,  # incremental MERGEs of two runs must never overlap
    dagrun_timeout=timedelta(hours=6),
    default_args=DEFAULT_ARGS,
    on_failure_callback=slack_alert(FAILURE_TEXT),
    deadline=DeadlineAlert(
        reference=DeadlineReference.DAGRUN_QUEUED_AT,
        interval=timedelta(hours=3),
        callback=AsyncCallback(
            SlackWebhookNotifier,
            kwargs={
                "slack_webhook_conn_id": SLACK_CONN_ID,
                "text": ":hourglass: rpde_daily missed its 3-hour deadline (SLA 07:00 Berlin).",
            },
        ),
    ),
    tags=["railpulse", "dbt", "silver", "gold"],
    doc_md=__doc__,
)
def rpde_daily() -> None:
    """Wait for bronze, build silver and gold with dbt, announce gold."""

    @task.sensor(poke_interval=600, timeout=3 * 3600, mode="reschedule", inlets=[BRONZE])
    def bronze_ready(
        data_interval_end: datetime, inlet_events: Mapping[Asset, Sequence[Any]]
    ) -> PokeReturnValue:
        """True once the newest bronze event is after the service day's last trains."""
        needed = data_interval_end - BRONZE_READY_BEFORE_END
        try:
            latest = inlet_events[BRONZE][-1].timestamp
        except IndexError:  # no bronze load yet: trigger rpde_ingest
            return PokeReturnValue(is_done=False)
        return PokeReturnValue(is_done=latest >= needed, xcom_value=latest.isoformat())

    @task(outlets=[GOLD])
    def publish_gold(data_interval_start: datetime, outlet_events: Mapping[Asset, Any]) -> str:
        """Tell the quality DAG which service day gold now holds."""
        day = pendulum.instance(data_interval_start).in_timezone(BERLIN).date().isoformat()
        outlet_events[GOLD].extra = {"service_day": day}
        return day

    dbt = DbtTaskGroup(
        group_id="dbt",
        project_config=ProjectConfig(
            dbt_project_path=DBT_PROJECT,
            manifest_path=DBT_PROJECT / "target" / "manifest.json",
            install_dbt_deps=False,  # packages are installed in the image (Dockerfile)
        ),
        profile_config=ProfileConfig(
            profile_name="railpulse",
            target_name=RPDE_ENV,
            profile_mapping=DatabricksTokenProfileMapping(
                conn_id=DATABRICKS_CONN_ID,
                profile_args={"catalog": CATALOG, "schema": "silver", "threads": 1},
            ),
        ),
        execution_config=ExecutionConfig(
            dbt_executable_path=DBT_EXECUTABLE,
            invocation_mode=InvocationMode.SUBPROCESS,  # dbt lives in its own virtualenv
        ),
        render_config=RenderConfig(
            load_method=LoadMode.DBT_MANIFEST,  # parsed at image build: no dbt run at DAG parse
            test_behavior=TestBehavior.BUILD,  # one task per node: build = run + its tests
            # Elementary's tables update in on-run-end hooks; analyses are run by hand
            exclude=["package:elementary", "resource_type:analysis"],
            # A test on several models (e.g. silver vs gold reconciliation) runs as its own
            # task after all of them; inside one model's build it would see the others stale.
            should_detach_multiple_parents_tests=True,
        ),
        operator_args={
            "pool": DATABRICKS_POOL,
            "vars": {"backfill_from": BACKFILL_DAY, "backfill_to": BACKFILL_DAY},
        },
    )

    bronze_ready() >> dbt >> publish_gold()


rpde_daily()
