"""Write orchestration/.env for local Airflow from the root .env (``make airflow-env``).

The Airflow containers have no ``az`` login and cannot open a browser, so they get:

- the Databricks connection with a short-lived personal access token (dev only, ADR-0012);
- a user delegation SAS for the raw container, signed with your Entra login, valid 6 days,
  limited to read/add/create/write/list on ``raw`` (storage account keys stay disabled);
- the claims database settings, pointed at the ``db`` container on the shared network;
- the bronze job id from the deployed Asset Bundle, as an Airflow variable.

Values are never printed; the file is written with owner-only permissions.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path

SAS_VALID_FOR = timedelta(days=6)  # a user delegation SAS may live at most 7 days
REQUIRED = (
    "DATABRICKS_HOST",
    "DATABRICKS_WAREHOUSE_HTTP_PATH",
    "AIRFLOW_DATABRICKS_TOKEN",
    "SLACK_WEBHOOK_URL",
    "CLAIMS_DB_PASSWORD",
    "CLAIMS_CDC_PASSWORD",
    "LAKE_ACCOUNT",
)


def check_settings(env: Mapping[str, str]) -> None:
    """Fail with the names (never the values) of missing or malformed settings."""
    missing = [k for k in REQUIRED if not env.get(k, "").strip()]
    if missing:
        raise SystemExit(f"Fill these in .env first: {', '.join(missing)}")
    if not env["AIRFLOW_DATABRICKS_TOKEN"].startswith("dapi"):
        raise SystemExit("AIRFLOW_DATABRICKS_TOKEN must be a Databricks token (starts with dapi)")
    if not env["SLACK_WEBHOOK_URL"].startswith("https://hooks.slack.com/"):
        raise SystemExit("SLACK_WEBHOOK_URL must start with https://hooks.slack.com/")


def bronze_job_id(bundle_summary: str) -> str:
    """The deployed bronze_files job id from ``databricks bundle summary -o json``."""
    job = json.loads(bundle_summary)["resources"]["jobs"]["bronze_files"]
    job_id = str(job.get("id", ""))
    if not job_id:
        raise SystemExit("bronze_files is not deployed yet: run make bundle-deploy")
    return job_id


def build_env(env: Mapping[str, str], sas: str, job_id: str) -> str:
    """The .env text. Values are single-quoted, so Docker Compose takes them literally."""
    host = env["DATABRICKS_HOST"].strip().rstrip("/")
    host = host if host.startswith("https://") else f"https://{host}"
    databricks = {
        "conn_type": "databricks",
        "host": host,
        "password": env["AIRFLOW_DATABRICKS_TOKEN"].strip(),
        "extra": {"http_path": env["DATABRICKS_WAREHOUSE_HTTP_PATH"].strip()},
    }
    slack = {"conn_type": "slackwebhook", "password": env["SLACK_WEBHOOK_URL"].strip()}
    values = {
        "RPDE_ENV": env.get("RPDE_ENV", "dev"),
        "AIRFLOW_CONN_DATABRICKS_DEFAULT": json.dumps(databricks, separators=(",", ":")),
        "AIRFLOW_CONN_SLACK_ALERTS": json.dumps(slack, separators=(",", ":")),
        "AIRFLOW_VAR_RPDE_BRONZE_JOB_ID": job_id,
        # for edr (Elementary) and its profile in include/dbt/profiles.yml
        "DATABRICKS_HOST": host,
        "DATABRICKS_WAREHOUSE_HTTP_PATH": env["DATABRICKS_WAREHOUSE_HTTP_PATH"].strip(),
        "DATABRICKS_TOKEN": env["AIRFLOW_DATABRICKS_TOKEN"].strip(),
        "SLACK_WEBHOOK_URL": env["SLACK_WEBHOOK_URL"].strip(),
        # claims jobs: the database container on the shared Docker network
        "CLAIMS_DB_HOST": "db",
        "CLAIMS_DB_PORT": "5432",
        "CLAIMS_DB_NAME": env.get("CLAIMS_DB_NAME", "claims"),
        "CLAIMS_DB_USER": env.get("CLAIMS_DB_USER", "claims"),
        "CLAIMS_DB_PASSWORD": env["CLAIMS_DB_PASSWORD"],
        "CLAIMS_CDC_PASSWORD": env["CLAIMS_CDC_PASSWORD"],
        "LAKE_ACCOUNT": env["LAKE_ACCOUNT"],
        "RAW_SAS_TOKEN": sas,
    }
    for key, value in values.items():
        if "'" in value or "\n" in value:
            raise SystemExit(f"{key} contains a quote or line break; check .env")
    header = "# Written by `make airflow-env`. Git-ignored. Re-run it when the SAS expires.\n"
    return header + "".join(f"{k}='{v}'\n" for k, v in values.items())


def _run(cmd: list[str]) -> str:
    """Run a CLI that is already logged in (az, databricks); return its stdout."""
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()  # noqa: S603


def main() -> None:
    """Collect the values, write orchestration/.env, print what was written (names only)."""
    env = dict(os.environ)
    check_settings(env)
    expiry = (datetime.now(UTC) + SAS_VALID_FOR).strftime("%Y-%m-%dT%H:%MZ")
    sas = _run(
        [
            "az", "storage", "container", "generate-sas",
            "--account-name", env["LAKE_ACCOUNT"], "--name", "raw",
            "--permissions", "racwl", "--expiry", expiry, "--https-only",
            "--auth-mode", "login", "--as-user", "-o", "tsv",
        ]
    )  # fmt: skip
    summary = _run(
        ["databricks", "bundle", "summary", "-t", env.get("RPDE_ENV", "dev"), "-o", "json"]
    )
    target = Path("orchestration/.env")
    target.write_text(build_env(env, sas, bronze_job_id(summary)))
    target.chmod(0o600)
    names = [line.split("=", 1)[0] for line in target.read_text().splitlines()[1:]]
    print(f"Wrote {target} ({len(names)} settings): {', '.join(names)}")
    print(f"Raw SAS valid until {expiry} (UTC); run make airflow-env again before then.")


if __name__ == "__main__":
    main()
