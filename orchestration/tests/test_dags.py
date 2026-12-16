"""DAG integrity tests: run in the Airflow image with `make airflow-test` (astro dev pytest).

They load every DAG the way the scheduler does and check the rules the platform relies
on, so a broken import or a missing retry fails in CI, not at 04:00.
"""

from __future__ import annotations

import pytest
from airflow.models import DagBag
from include.rpde.quality import GOLD_CHECKS, count_sql, date_key, evaluate
from include.rpde.settings import BRONZE, DATABRICKS_POOL, GOLD

EXPECTED_DAGS = {"rpde_ingest", "rpde_daily", "rpde_quality"}


@pytest.fixture(scope="session")
def dagbag() -> DagBag:
    # Tests read dagbag.dags[...]: get_dag() queries the metadata DB, which tests do not have.
    return DagBag(dag_folder="dags")


def test_no_import_errors(dagbag: DagBag) -> None:
    assert dagbag.import_errors == {}


def test_expected_dags(dagbag: DagBag) -> None:
    assert set(dagbag.dag_ids) == EXPECTED_DAGS


@pytest.mark.parametrize("dag_id", sorted(EXPECTED_DAGS))
def test_platform_rules(dagbag: DagBag, dag_id: str) -> None:
    dag = dagbag.dags[dag_id]
    assert dag.catchup is False, "missed intervals are caught up by the incremental loads"
    assert dag.max_active_runs == 1, "runs of one pipeline must never overlap"
    assert dag.on_failure_callback, "every DAG alerts Slack on failure"
    assert "railpulse" in dag.tags
    assert dag.dagrun_timeout is not None
    for t in dag.tasks:
        assert t.retries >= 1, f"{t.task_id} has no retries"
        assert t.owner == "data-engineering"


def test_daily_is_keyed_on_the_service_day(dagbag: DagBag) -> None:
    timetable = dagbag.dags["rpde_daily"].timetable
    # interval timetable: logical date = interval start = the service day, 04:00 Berlin
    assert type(timetable).__name__ == "CronDataIntervalTimetable"
    assert timetable.expression == "0 4 * * *"
    assert str(timetable.timezone) == "Europe/Berlin"


def test_daily_dbt_tasks_use_the_pool(dagbag: DagBag) -> None:
    dag = dagbag.dags["rpde_daily"]
    dbt_tasks = [t for t in dag.tasks if t.task_id.startswith("dbt.")]
    ids = {t.task_id for t in dbt_tasks}
    assert len(dbt_tasks) > 30, "Cosmos should render one task per dbt node"
    assert {"dbt.stop_event_model_build", "dbt.fct_stop_event_model_build"} <= ids
    # ephemeral models render as EmptyOperator: they run inside the models that use them
    queries = [t for t in dbt_tasks if t.task_type != "EmptyOperator"]
    assert all(t.pool == DATABRICKS_POOL for t in queries)
    assert not any("elementary" in i for i in ids)
    assert not any("analysis" in i for i in ids)


def test_daily_dbt_order(dagbag: DagBag) -> None:
    dag = dagbag.dags["rpde_daily"]
    fact = dag.get_task("dbt.fct_stop_event_model_build")
    assert "dbt.stop_event_model_build" in fact.upstream_task_ids
    assert dag.get_task("bronze_ready").downstream_task_ids
    # a test on several models runs once, after all of them (not inside one model's build)
    reconcile = dag.get_task("dbt.gold_stop_events_reconcile_with_silver_test")
    assert {
        "dbt.stop_event_model_build",
        "dbt.fct_stop_event_model_build",
        "dbt.fct_station_day_model_build",
    } <= reconcile.upstream_task_ids


def test_assets_connect_the_dags(dagbag: DagBag) -> None:
    ingest = dagbag.dags["rpde_ingest"]
    assert BRONZE in ingest.get_task("bronze_files").outlets
    daily = dagbag.dags["rpde_daily"]
    assert BRONZE in daily.get_task("bronze_ready").inlets
    assert GOLD in daily.get_task("publish_gold").outlets
    assert "rpde_quality" in {d for d in dagbag.dag_ids}


def test_retention_runs_before_the_claims_extract(dagbag: DagBag) -> None:
    dag = dagbag.dags["rpde_ingest"]
    assert dag.get_task("claims_retention").downstream_task_ids == {"claims_extract"}
    assert "claims_simulate" in dag.get_task("claims_retention").upstream_task_ids


def test_quality_maps_over_every_check(dagbag: DagBag) -> None:
    dag = dagbag.dags["rpde_quality"]
    assert dag.get_task("count_rows").pool == DATABRICKS_POOL
    assert dag.get_task("elementary_alerts").trigger_rule == "all_done"


def test_date_key() -> None:
    assert date_key("2026-12-05") == 20261205


def test_count_sql_uses_the_date_column() -> None:
    claim = next(c for c in GOLD_CHECKS if c.table == "fct_claim")
    sql = count_sql("rpde_dev", claim, "2026-12-05")
    assert sql == (
        "SELECT count(*) FROM rpde_dev.gold.fct_claim WHERE submitted_date_key = 20261205"
    )


def test_count_sql_rejects_a_bad_day() -> None:
    with pytest.raises(ValueError):
        count_sql("rpde_dev", GOLD_CHECKS[0], "2026-12-05; DROP TABLE x")


def test_evaluate_fails_only_required_empty_tables() -> None:
    lines, failures = evaluate(
        [
            {"table": "fct_stop_event", "required": True, "rows": 0},
            {"table": "fct_claim", "required": False, "rows": 0},
            {"table": "fct_station_day", "required": True, "rows": 5268},
        ]
    )
    assert failures == ["fct_stop_event"]
    assert lines[1] == "✅ fct_station_day: 5,268 rows"
