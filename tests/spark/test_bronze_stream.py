"""Bronze stream logic on a local Spark (CI installs the spark group; skipped elsewhere)."""

import shutil
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

pyspark = pytest.importorskip("pyspark")
if shutil.which("java") is None:
    pytest.skip("Spark needs Java", allow_module_level=True)

from azure.schemaregistry.encoder.avroencoder import AvroEncoder  # noqa: E402
from pyspark.sql import SparkSession  # noqa: E402
from pyspark.sql import types as T  # noqa: E402, N812

from railpulse.streaming import bronze  # noqa: E402
from railpulse.streaming.contract import SCHEMA, schema_json  # noqa: E402

T0 = datetime(2026, 12, 15, 17, 0, tzinfo=UTC)
RAW_SCHEMA = T.StructType([
    T.StructField("topic", T.StringType()),
    T.StructField("partition", T.IntegerType()),
    T.StructField("offset", T.LongType()),
    T.StructField("enqueued_ts", T.TimestampType()),
    T.StructField("key", T.BinaryType()),
    T.StructField("value", T.BinaryType()),
    T.StructField("headers", T.ArrayType(T.StructType([
        T.StructField("key", T.StringType()), T.StructField("value", T.BinaryType())]))),
    T.StructField("ingested_ts", T.TimestampType()),
])  # fmt: skip


@pytest.fixture(scope="module")
def spark():
    from pyspark.version import __version__ as v

    s = (
        SparkSession.builder.master("local[2]")
        .config("spark.jars.packages", f"org.apache.spark:spark-avro_2.13:{v}")
        .config("spark.sql.shuffle.partitions", "2")
        .config("spark.sql.session.timeZone", "UTC")
        .getOrCreate()
    )
    yield s
    s.stop()


def _encoder():
    registry = SimpleNamespace(register_schema=lambda *a, **k: SimpleNamespace(id="s1"))
    return AvroEncoder(client=registry, group_name="g", auto_register=True)


def _event(journey, minute_late, observed, time_type="REAL", eva="8000105", planned=T0):
    effective = planned + timedelta(minutes=minute_late)
    import hashlib

    content = f"{journey}|{eva}|arrival|{effective}|{time_type}"
    return {
        "event_id": hashlib.sha256(content.encode()).hexdigest(), "journey_id": journey,
        "eva": eva, "kind": "arrival", "category": "ICE", "journey_number": "571",
        "line": None, "planned_utc": planned, "effective_utc": effective,
        "time_type": time_type, "planned_platform": "7", "platform": "9",
        "is_cancelled": False, "is_additional": False, "observed_utc": observed,
    }  # fmt: skip


def _raw_rows(records, extra=()):
    enc = _encoder()
    rows = []
    for i, r in enumerate(records):
        msg = enc.encode(r, schema=SCHEMA)
        headers = [("content-type", msg["content_type"].encode())]
        rows.append(("t", 0, i, r["observed_utc"], None, msg["content"], headers, T0))
    for j, (value, headers) in enumerate(extra):
        rows.append(("t", 1, j, T0, None, value, headers, T0))
    return rows


def _run(df, path, checkpoint, mode="append"):
    q = (
        df.writeStream.format("parquet").outputMode(mode)
        .option("checkpointLocation", checkpoint).option("path", path)
        .trigger(availableNow=True).start()
    )  # fmt: skip
    q.awaitTermination()


def test_decode_dedup_dlq_and_windows(spark, tmp_path):
    seen = [T0 + timedelta(minutes=m) for m in (0, 2, 4)]
    same = [_event("j1", 12, s) for s in seen]  # one version seen in 3 polls
    changed = _event("j1", 15, T0 + timedelta(minutes=6))  # a new version: delay changed
    on_time = _event("j2", 2, T0 + timedelta(minutes=6))
    forecast = _event("j3", 40, T0 + timedelta(minutes=6), time_type="PREVIEW")
    # A train 3 h later moves both watermarks on, so the earlier windows become final.
    later = T0 + timedelta(hours=3)
    late_clock = _event("j4", 0, later, planned=later)
    bad = [
        (b"not avro at all", [("content-type", b"avro/binary+s1")]),
        (b"{}", [("content-type", b"application/json")]),
        (b"x", []),
    ]
    raw_dir = tmp_path / "raw"
    spark.createDataFrame(
        _raw_rows([*same, changed, on_time, forecast, late_clock], bad), RAW_SCHEMA
    ).write.parquet(str(raw_dir))

    decoded = bronze.decode(
        spark.readStream.schema(RAW_SCHEMA).parquet(str(raw_dir)), schema_json()
    )
    _run(bronze.good_events(decoded), str(tmp_path / "events"), str(tmp_path / "ck_e"))
    _run(bronze.dead_letters(decoded), str(tmp_path / "dlq"), str(tmp_path / "ck_d"))

    events = spark.read.parquet(str(tmp_path / "events"))
    assert events.count() == 5  # 3 polls of one unchanged version collapse to 1
    assert events.where("journey_id = 'j1'").count() == 2  # both versions kept
    assert {r.schema_id for r in events.select("schema_id").collect()} == {"s1"}

    dlq = {r.dlq_reason for r in spark.read.parquet(str(tmp_path / "dlq")).collect()}
    assert dlq == {"avro_decode_failed", "not_avro", "missing_content_type"}

    stream = spark.readStream.schema(events.schema).parquet(str(tmp_path / "events"))
    _run(bronze.delay_windows(stream), str(tmp_path / "win"), str(tmp_path / "ck_w"))
    win = spark.read.parquet(str(tmp_path / "win")).where("eva = '8000105'").collect()
    by_start = {r.window_start_utc.replace(tzinfo=UTC): r for r in win}
    w = by_start[T0]  # j2 at 17:02 (on time) and j1 at 17:12 (12 min late)
    assert (w.events, w.on_time, w.delay_min_max) == (2, 1, 12)
    w2 = by_start[T0 + timedelta(minutes=15)]
    assert (w2.events, w2.delay_min_max) == (1, 15)  # j1's new version; PREVIEW j3 excluded
