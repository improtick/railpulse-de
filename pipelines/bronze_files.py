"""Databricks job task: Auto Loader from the landing volume into bronze, then stop.

``--group setup`` creates the shared tables; every other group loads its sources one after
the other and writes one ``ops.pipeline_runs`` row per source, also when it fails.
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime

from pyspark.sql import SparkSession

from railpulse.bronze import loader
from railpulse.bronze.sources import GROUPS, SPECS


def main() -> None:
    """Load one source group."""
    p = argparse.ArgumentParser()
    p.add_argument("--catalog", required=True)
    p.add_argument("--group", required=True, choices=["setup", *GROUPS])
    p.add_argument("--run-id", default="manual", help="{{job.run_id}} in the job")
    a = p.parse_args()

    spark = SparkSession.builder.getOrCreate()
    if a.group == "setup":
        loader.setup(spark, a.catalog)
        return

    root = f"/Volumes/{a.catalog}/ops/checkpoints/files"
    failed = []
    for name in GROUPS[a.group]:
        spec = SPECS[name]
        started, error = datetime.now(UTC), None
        try:
            stream = loader.read_source(spark, spec, f"{root}/{name}/_schema")
            loader.run(stream, spec, a.catalog, a.run_id, f"{root}/{name}")
        except Exception as exc:  # noqa: BLE001 - recorded, then the task fails below
            error = f"{type(exc).__name__}: {exc}"
            failed.append(name)
        loader.record_run(
            spark, a.catalog, run_id=a.run_id, task=a.group, spec=spec, started=started,
            error=error,
        )  # fmt: skip
        print(f"{spec.name} -> {a.catalog}.{spec.table}: {'FAILED ' + error if error else 'ok'}")
    if failed:
        raise RuntimeError(f"bronze load failed for {failed}; see {a.catalog}.ops.pipeline_runs")


if __name__ == "__main__":
    main()
