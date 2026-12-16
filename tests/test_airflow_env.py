import json

import pytest

from railpulse.orchestration.env_file import bronze_job_id, build_env, check_settings

GOOD = {
    "DATABRICKS_HOST": "adb-123.4.azuredatabricks.net",
    "DATABRICKS_WAREHOUSE_HTTP_PATH": "/sql/1.0/warehouses/abc",
    "AIRFLOW_DATABRICKS_TOKEN": "dapi" + "0" * 32,
    "SLACK_WEBHOOK_URL": "https://hooks.slack.com/services/T0/B0/x",
    "CLAIMS_DB_PASSWORD": "owner-pw",
    "CLAIMS_CDC_PASSWORD": "cdc-pw",
    "LAKE_ACCOUNT": "rpdedevlakeab12",
}


def parse(text: str) -> dict[str, str]:
    lines = [line for line in text.splitlines() if line and not line.startswith("#")]
    return {k: v.strip("'") for k, v in (line.split("=", 1) for line in lines)}


def test_build_env_connections_and_claims_host() -> None:
    env = parse(build_env(GOOD, sas="se=2026&sig=a%2Fb", job_id="42"))
    conn = json.loads(env["AIRFLOW_CONN_DATABRICKS_DEFAULT"])
    assert conn["host"] == "https://adb-123.4.azuredatabricks.net"
    assert conn["extra"]["http_path"] == "/sql/1.0/warehouses/abc"
    assert json.loads(env["AIRFLOW_CONN_SLACK_ALERTS"])["conn_type"] == "slackwebhook"
    assert env["AIRFLOW_VAR_RPDE_BRONZE_JOB_ID"] == "42"
    assert (env["CLAIMS_DB_HOST"], env["CLAIMS_DB_PORT"]) == ("db", "5432")
    assert env["RAW_SAS_TOKEN"] == "se=2026&sig=a%2Fb"
    assert env["RPDE_ENV"] == "dev"


def test_every_value_is_single_quoted() -> None:
    lines = build_env(GOOD, sas="s", job_id="1").splitlines()[1:]
    assert all(line.split("=", 1)[1].startswith("'") and line.endswith("'") for line in lines)


def test_quote_in_a_value_is_refused() -> None:
    with pytest.raises(SystemExit, match="CLAIMS_DB_PASSWORD"):
        build_env({**GOOD, "CLAIMS_DB_PASSWORD": "it's"}, sas="s", job_id="1")


def test_missing_settings_are_named_not_shown() -> None:
    with pytest.raises(SystemExit) as err:
        check_settings({**GOOD, "AIRFLOW_DATABRICKS_TOKEN": "", "SLACK_WEBHOOK_URL": " "})
    assert "AIRFLOW_DATABRICKS_TOKEN" in str(err.value)
    assert "SLACK_WEBHOOK_URL" in str(err.value)
    assert "owner-pw" not in str(err.value)


def test_token_and_webhook_shape() -> None:
    check_settings(GOOD)
    with pytest.raises(SystemExit, match="dapi"):
        check_settings({**GOOD, "AIRFLOW_DATABRICKS_TOKEN": "eyJhbGciOi"})
    with pytest.raises(SystemExit, match="hooks.slack.com"):
        check_settings({**GOOD, "SLACK_WEBHOOK_URL": "http://example.com"})


def test_bronze_job_id_from_bundle_summary() -> None:
    summary = {"resources": {"jobs": {"bronze_files": {"id": "987", "name": "x"}}}}
    assert bronze_job_id(json.dumps(summary)) == "987"
    with pytest.raises(SystemExit, match="bundle-deploy"):
        bronze_job_id(json.dumps({"resources": {"jobs": {"bronze_files": {}}}}))
