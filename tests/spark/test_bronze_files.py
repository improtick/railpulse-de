"""Bronze file loads on local Spark + Delta: quarantine, metrics, exactly once, replay.

Auto Loader (``cloudFiles``) exists only on Databricks, so the tests read the same files
with Spark's file source and the schema Auto Loader would infer; everything after the
read (shape, quarantine, idempotent writes, run metadata) is the production code.
"""

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest

pytest.importorskip("pyspark")

from railpulse.bronze import arrow, loader  # noqa: E402
from railpulse.bronze.sources import SPECS  # noqa: E402

FIXTURE = Path(__file__).parents[1] / "fixtures/openboards/departures_frankfurt.json"
CAT = "spark_catalog"
BINARY = "path STRING, modificationTime TIMESTAMP, length BIGINT, content BINARY"


@pytest.fixture(scope="module")
def landing(spark, tmp_path_factory):
    root = tmp_path_factory.mktemp("landing")
    board = root / "openboards/departures/date=2026-12-15/hour=17"
    board.mkdir(parents=True)
    shutil.copy(FIXTURE, board / "8000105_20261215T1702Z.json")
    broken = json.loads(FIXTURE.read_text())
    del broken["departures"][0]["timeSchedule"]
    (board / "8000105_20261215T1704Z.json").write_text(json.dumps(broken))

    claims = root / "claims/changes/date=2026-12-15"
    claims.mkdir(parents=True)
    rows = [
        {"change_id": 1, "table_name": "claim", "op": "I", "pk": 7,
         "row_data": {"claim_id": 7, "iban": "DE00"}, "changed_at": "2026-12-15T11:00:00+00:00",
         "tx_id": "1"},
        {"change_id": 2, "table_name": "claim", "op": "X", "pk": 7, "row_data": {},
         "changed_at": "2026-12-15T11:01:00+00:00", "tx_id": "2"},
    ]  # fmt: skip
    (claims / "changes_000000000001_000000000002.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows)
    )

    stations = root / "stations/sha=ab12"
    stations.mkdir(parents=True)
    (stations / "D_Bahnhof_2020_alle.CSV").write_bytes(
        "EVA_NR;DS100;NAME;Verkehr;Laenge;Breite\n"
        "8000261;MH;München Hbf;FV;11,558335;48,140232\n"
        "x;XX;Broken;RV;1,0;2,0\n".encode("cp1252")
    )

    import pyarrow as pa
    import pyarrow.parquet as pq

    history = root / "history/month=2026-11"
    history.mkdir(parents=True)
    pq.write_table(  # like the piebro files: timestamps in nanoseconds
        pa.table({
            "id": ["a1", "a2"],
            "arrival_planned_time": pa.array(
                [datetime(2026, 11, 3, 8, 0), datetime(2026, 11, 3, 9, 30)],  # noqa: DTZ001
                type=pa.timestamp("ns"),
            ),
            "delay_in_min": pa.array([3, 61], type=pa.int32()),
        }),
        history / "data-2026-11.parquet",
    )  # fmt: skip

    for db in ("bronze", "ops"):
        spark.sql(f"CREATE DATABASE IF NOT EXISTS {db}")
    loader.setup(spark, CAT)
    return root


def _stream(spark, landing, spec):
    """What Auto Loader would give: the folder as a stream with the inferred schema."""
    path = str(landing / spec.folder)
    if spec.fmt == "binaryFile":
        return spark.readStream.format("binaryFile").schema(BINARY).load(path)
    opts = {"multiLine": "true"} if spec.name.startswith("openboards") else {}
    hints = spec.schema_hints or None
    schema = hints or spark.read.options(**opts).json(path).schema
    return spark.readStream.options(**opts).schema(schema).json(path)


def _load(spark, landing, tmp_path, name, run_id="r1"):
    spec = SPECS[name]
    stream = _stream(spark, landing, spec)
    loader.run(stream, spec, CAT, run_id, str(tmp_path / name), landing=str(landing))
    return spec


def test_boards_explode_with_lineage_and_quarantine(spark, landing, tmp_path):
    _load(spark, landing, tmp_path, "openboards_departures")
    events = spark.table("bronze.openboards_events")
    assert events.count() == 3  # 2 + 2 entries, one without timeSchedule quarantined
    row = events.where("journeyId = '20261215-d4e5f6'").first()
    assert row.kind == "departures" and row.board_eva == "8000105"
    assert row.slot_utc == datetime(2026, 12, 15, 17, 2)  # noqa: DTZ001
    assert row._source_file.endswith(".json") and row._run_id == "r1"
    q = spark.table("bronze.quarantine").where("source = 'openboards_departures'").collect()
    assert [r.reason for r in q] == ["missing timeSchedule"]
    assert "20261215-a1b2c3" in q[0].payload


def test_rerun_on_same_checkpoint_adds_nothing(spark, landing, tmp_path):
    _load(spark, landing, tmp_path, "claims_changes")
    _load(spark, landing, tmp_path, "claims_changes")
    good = spark.table("bronze.claims_changes").collect()
    assert len(good) == 1 and json.loads(good[0].row_data)["iban"] == "DE00"
    bad = spark.table("bronze.quarantine").where("source = 'claims_changes'").collect()
    assert [r.reason for r in bad] == ["unknown op"]


def test_retried_batch_is_written_once(spark, landing, tmp_path):
    spec = SPECS["claims_changes"]
    batch = loader.shape(
        spark.read.schema(spec.schema_hints).json(str(landing / spec.folder)), spec, "r9"
    )
    before = spark.table("bronze.claims_changes").count()
    for _ in range(2):  # the same batch id twice = a retry after a crash
        loader.write_batch(batch, 0, spec=spec, catalog=CAT, run_id="r9", app_id="retry-test")
    assert spark.table("bronze.claims_changes").count() == before + 1
    metrics = spark.table("ops.bronze_batches").where("run_id = 'r9'").collect()
    assert [(m.rows_good, m.rows_quarantined) for m in metrics] == [(1, 1)]


def test_binary_parser_and_run_metadata(spark, landing, tmp_path):
    spec = _load(spark, landing, tmp_path, "stations", run_id="r2")
    loader.record_run(spark, CAT, run_id="r2", task="stations", spec=spec,
                      started=datetime.now(UTC), error=None)  # fmt: skip
    st = spark.table("bronze.stations").collect()
    assert [(s.eva, s.name, s.version_sha) for s in st] == [("8000261", "München Hbf", "ab12")]
    run = spark.table("ops.pipeline_runs").where("run_id = 'r2'").first()
    assert (run.status, run.rows_in, run.rows_good, run.rows_quarantined) == ("succeeded", 2, 1, 1)


def test_new_checkpoint_gets_a_new_writer_id(tmp_path):
    spec = SPECS["history"]
    first = loader.app_id(spec, str(tmp_path / "ck"))
    assert loader.app_id(spec, str(tmp_path / "ck")) == first
    shutil.rmtree(tmp_path / "ck")
    assert loader.app_id(spec, str(tmp_path / "ck")) != first


def test_nanosecond_parquet_lands_as_exact_epoch_nanos(spark, landing, tmp_path):
    cols = arrow.file_columns(str(landing / "history"))
    assert arrow.spark_ddl(cols) == (
        "`id` STRING, `arrival_planned_time` BIGINT, `delay_in_min` INT"
    )
    _load(spark, landing, tmp_path, "history")
    rows = spark.sql(
        "SELECT id, timestamp_micros(arrival_planned_time DIV 1000) AS planned, delay_in_min "
        "FROM bronze.history_stops ORDER BY id"
    ).collect()
    assert [(r.id, r.planned, r.delay_in_min) for r in rows] == [
        ("a1", datetime(2026, 11, 3, 8, 0), 3),  # noqa: DTZ001
        ("a2", datetime(2026, 11, 3, 9, 30), 61),  # noqa: DTZ001
    ]


def test_broken_parquet_file_becomes_one_quarantine_row():
    import pyarrow as pa

    files = pa.RecordBatch.from_pydict({
        "path": ["/x/history/month=2026-10/data-2026-10.parquet"],
        "modified": pa.array([datetime(2026, 12, 15, tzinfo=UTC)], pa.timestamp("us", tz="UTC")),
        "content": pa.array([b"not parquet"], pa.binary()),
    })  # fmt: skip
    out = list(arrow.map_parquet({"id": pa.string()}, iter([files])))
    row = out[0].to_pylist()[0]
    assert row["id"] is None and row["_quarantine_reason"].startswith("unreadable parquet")
