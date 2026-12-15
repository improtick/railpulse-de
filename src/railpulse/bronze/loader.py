"""Auto Loader from the landing volume into bronze Delta tables, with quarantine and metrics.

Every micro-batch is written by ``write_batch``: good rows to the bronze table, failed rows
to ``bronze.quarantine`` with the reason and the original payload, and one metrics row to
``ops.bronze_batches``. Each write carries ``txnAppId``/``txnVersion``, so a retried batch
never writes twice (exactly once across three tables).
"""

from __future__ import annotations

import functools
import time
from datetime import UTC, datetime
from pathlib import Path

from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql import functions as F  # noqa: N812

from railpulse.bronze import arrow
from railpulse.bronze.parsers import map_files, output_schema
from railpulse.bronze.sources import LANDING, Spec

REASON, PAYLOAD = "_quarantine_reason", "_payload"
RESCUED = "_rescued_data"

DDL = {
    "bronze.quarantine": """
        source STRING COMMENT 'Spec name, e.g. openboards_arrivals',
        source_file STRING, file_modified_ts TIMESTAMP,
        reason STRING COMMENT 'First failed rule',
        payload STRING COMMENT 'The row or line as JSON text, for repair and replay',
        ingested_ts TIMESTAMP, run_id STRING""",
    "ops.bronze_batches": """
        run_id STRING, source STRING, batch_id BIGINT, files BIGINT,
        rows_good BIGINT, rows_quarantined BIGINT, written_ts TIMESTAMP""",
    "ops.pipeline_runs": """
        run_id STRING COMMENT 'Databricks job run id; joins system.billing.usage for cost',
        task STRING, source STRING, target_table STRING,
        status STRING COMMENT 'succeeded or failed',
        batches BIGINT, files BIGINT, rows_in BIGINT, rows_good BIGINT, rows_quarantined BIGINT,
        started_ts TIMESTAMP, finished_ts TIMESTAMP, duration_s DOUBLE, error STRING""",
}


def setup(spark: SparkSession, catalog: str) -> None:
    """Create the shared tables once, before parallel tasks append to them."""
    for table, cols in DDL.items():
        spark.sql(f"CREATE TABLE IF NOT EXISTS {catalog}.{table} ({cols}) USING DELTA")


def read_source(spark: SparkSession, spec: Spec, schema_location: str) -> DataFrame:
    """Auto Loader stream over one landing folder (Databricks only)."""
    folder = f"{LANDING}/{spec.folder}"
    reader = (
        spark.readStream.format("cloudFiles")
        .option("cloudFiles.format", spec.fmt)
        .option("pathGlobFilter", spec.glob)
    )
    if spec.fmt == "json":
        reader = (
            reader.option("cloudFiles.schemaLocation", schema_location)
            # a new column stops the stream once; the task retry restarts with the wider schema
            .option("cloudFiles.schemaEvolutionMode", "addNewColumns")
            .option("cloudFiles.inferColumnTypes", "false")  # default: bronze keeps the text
        )
    if spec.schema_hints:
        reader = reader.option("cloudFiles.schemaHints", spec.schema_hints)
    return reader.options(**spec.options).load(folder)  # spec options win over defaults


def _lineage() -> list[Column]:
    return [
        F.col("_metadata.file_path").alias("_source_file"),
        F.col("_metadata.file_modification_time").alias("_file_modified_ts"),
    ]


def _boards(df: DataFrame, kind: str) -> DataFrame:
    """One row per board entry; station and poll slot come from the file name."""
    name = F.regexp_extract(F.col("_metadata.file_path"), r"/(\d+)_(\d{8}T\d{4})Z\.json$", 0)
    extra = [F.col(RESCUED)] if RESCUED in df.columns else []
    meta = df.select("meta.*").columns if "meta" in df.columns else []
    truncated = F.col("meta.truncatedTransportTypes") if "truncatedTransportTypes" in meta else None
    return (
        df.select(
            *_lineage(),
            F.lit(kind).alias("kind"),
            F.regexp_extract(name, r"/(\d+)_", 1).alias("board_eva"),
            F.to_timestamp(F.regexp_extract(name, r"_(\d{8}T\d{4})Z", 1), "yyyyMMdd'T'HHmm").alias(
                "slot_utc"
            ),
            (truncated if truncated is not None else F.lit(None).cast("array<string>")).alias(
                "truncated_types"
            ),
            F.explode(F.col(kind)).alias("ev"),
            *extra,
        )
        .select("*", "ev.*")
        .drop("ev")
    )


def shape(df: DataFrame, spec: Spec, run_id: str, landing: str = LANDING) -> DataFrame:
    """Lineage columns, one row per record, and the quarantine reason (null = good)."""
    if spec.parser:
        files = df.select(
            F.col("_metadata.file_path").alias("path"),
            F.col("_metadata.file_modification_time").alias("modified"),
            "content",
        )
        if spec.parser == "parquet":  # schema = union of the footers, read on the driver
            cols = arrow.file_columns(f"{landing}/{spec.folder}")
            ddl = "_source_file STRING, _file_modified_ts TIMESTAMP, "
            ddl += f"{arrow.spark_ddl(cols)}, _quarantine_reason STRING, _payload STRING"
            out = files.mapInArrow(functools.partial(arrow.map_parquet, cols), ddl)
        else:
            out = files.mapInPandas(
                functools.partial(map_files, spec.parser), output_schema(spec.parser)
            )
    elif spec.name.startswith("openboards_"):
        out = _boards(df, spec.name.removeprefix("openboards_"))
    else:
        out = df.select("*", *_lineage())
    if REASON not in out.columns:
        out = out.withColumn(REASON, F.lit(None).cast("string"))
    rules = list(spec.rules)
    if RESCUED in out.columns:
        rules.insert(0, (f"{RESCUED} IS NOT NULL", "rescued data: type or field mismatch"))
    reason = F.col(REASON)
    for condition, why in reversed(rules):  # the first rule that fails wins
        reason = F.when(F.expr(condition), F.lit(why)).otherwise(reason)
    return out.withColumn(REASON, F.coalesce(F.col(REASON), reason)).withColumns(
        {"_ingested_ts": F.current_timestamp(), "_run_id": F.lit(run_id)}
    )


def write_batch(
    batch: DataFrame, batch_id: int, *, spec: Spec, catalog: str, run_id: str, app_id: str
) -> None:
    """``foreachBatch`` body: bronze rows, quarantine rows and one metrics row, each once."""
    stats = batch.agg(
        F.count_if(F.col(REASON).isNull()).alias("good"),
        F.count_if(F.col(REASON).isNotNull()).alias("bad"),
        F.count_distinct("_source_file").alias("files"),
    ).first()
    if stats is None or stats["files"] == 0:
        return

    def append(df: DataFrame, table: str, app: str) -> None:
        (
            df.write.format("delta")
            .mode("append")
            .option("txnAppId", app)
            .option("txnVersion", batch_id)
            .option("mergeSchema", "true")  # Auto Loader's new columns reach the table too
            .saveAsTable(f"{catalog}.{table}")
        )

    extra = [c for c in (PAYLOAD,) if c in batch.columns]
    if stats["good"]:
        append(batch.where(F.col(REASON).isNull()).drop(REASON, *extra), spec.table, app_id)
    if stats["bad"]:
        data_cols = [c for c in batch.columns if not c.startswith("_") or c == RESCUED]
        payload = F.to_json(F.struct(*data_cols)) if data_cols else F.lit(None)
        if extra:
            payload = F.coalesce(F.col(PAYLOAD), payload)
        bad = batch.where(F.col(REASON).isNotNull()).select(
            F.lit(spec.name).alias("source"),
            F.col("_source_file").alias("source_file"),
            F.col("_file_modified_ts").alias("file_modified_ts"),
            F.col(REASON).alias("reason"),
            payload.alias("payload"),
            F.col("_ingested_ts").alias("ingested_ts"),
            F.col("_run_id").alias("run_id"),
        )
        append(bad, "bronze.quarantine", f"{app_id}:quarantine")
    metrics = batch.sparkSession.createDataFrame(
        [
            (
                run_id,
                spec.name,
                batch_id,
                stats["files"],
                stats["good"],
                stats["bad"],
                datetime.now(UTC).replace(tzinfo=None),
            )
        ],
        "run_id STRING, source STRING, batch_id BIGINT, files BIGINT, rows_good BIGINT, "
        "rows_quarantined BIGINT, written_ts TIMESTAMP",
    )
    append(metrics, "ops.bronze_batches", f"{app_id}:metrics")


def app_id(spec: Spec, checkpoint: str) -> str:
    """Writer id for idempotent writes, renewed whenever the checkpoint is new.

    Batch ids restart at 0 with a new checkpoint; a stable id would make Delta skip those
    batches as already written. The epoch file lives and dies with the checkpoint.
    """
    marker = Path(checkpoint) / "_epoch"
    if not marker.exists():
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(str(time.time_ns()))
    return f"rpde_bronze_{spec.name}_{marker.read_text().strip()}"


def run(
    stream: DataFrame,
    spec: Spec,
    catalog: str,
    run_id: str,
    checkpoint: str,
    landing: str = LANDING,
) -> None:
    """Load everything new for one spec, then stop (Trigger.AvailableNow)."""
    body = functools.partial(
        write_batch, spec=spec, catalog=catalog, run_id=run_id, app_id=app_id(spec, checkpoint)
    )
    query = (
        shape(stream, spec, run_id, landing)
        .writeStream.foreachBatch(body)
        .option("checkpointLocation", checkpoint)
        .trigger(availableNow=True)
        .start()
    )
    query.awaitTermination()


def _short(error: str | None, head: int = 800, tail: int = 3000) -> str | None:
    """Keep the start (what failed) and the end (why): the root cause sits at the end."""
    if error is None or len(error) <= head + tail:
        return error
    return f"{error[:head]}\n[...]\n{error[-tail:]}"


def record_run(
    spark: SparkSession,
    catalog: str,
    *,
    run_id: str,
    task: str,
    spec: Spec,
    started: datetime,
    error: str | None,
) -> None:
    """One row per task and source in ``ops.pipeline_runs`` (the run-metadata table)."""
    finished = datetime.now(UTC)
    totals = (
        spark.table(f"{catalog}.ops.bronze_batches")
        .where((F.col("run_id") == run_id) & (F.col("source") == spec.name))
        .agg(
            F.count("*").alias("batches"),
            F.coalesce(F.sum("files"), F.lit(0)).alias("files"),
            F.coalesce(F.sum("rows_good"), F.lit(0)).alias("good"),
            F.coalesce(F.sum("rows_quarantined"), F.lit(0)).alias("bad"),
        )
        .first()
    )
    batches, files, good, bad = (totals or (0, 0, 0, 0))[:4]
    row = (
        run_id, task, spec.name, spec.table, "failed" if error else "succeeded",
        batches, files, good + bad, good, bad,
        started.replace(tzinfo=None), finished.replace(tzinfo=None),
        (finished - started).total_seconds(), _short(error),
    )  # fmt: skip
    df = spark.createDataFrame([row], DDL["ops.pipeline_runs"])
    df.write.format("delta").mode("append").saveAsTable(f"{catalog}.ops.pipeline_runs")
