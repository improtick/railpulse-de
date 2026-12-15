import io
import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import avro.io
import avro.schema
from azure.schemaregistry.encoder.avroencoder import AvroEncoder

from railpulse.ingest.jobs import publish_boards
from railpulse.ingest.store import MemoryStore
from railpulse.sources.db_openboards import parse_board
from railpulse.streaming.contract import SCHEMA, schema_json, to_record
from railpulse.streaming.producer import MemoryPublisher, group_by_partition, partition_for

BOARD = (Path(__file__).parent / "fixtures/openboards/departures_frankfurt.json").read_bytes()
SLOT = datetime(2026, 12, 15, 17, 40, tzinfo=UTC)


class FakeRegistry:
    """Stands in for SchemaRegistryClient: hands out one id per schema."""

    def __init__(self) -> None:
        self.registered: list[str] = []

    def register_schema(self, group, name, definition, fmt, **kwargs):
        self.registered.append(name)
        return SimpleNamespace(id="a1b2c3")


def test_same_content_keeps_its_event_id_across_polls():
    event = parse_board(BOARD, "departures")[0]
    first = to_record(event, SLOT)
    later = to_record(event, datetime(2026, 12, 15, 17, 42, tzinfo=UTC))
    assert first["event_id"] == later["event_id"]
    assert first["observed_utc"] != later["observed_utc"]


def test_avro_roundtrip_with_registry_content_type():
    registry = FakeRegistry()
    encoder = AvroEncoder(client=registry, group_name="rpde-contracts", auto_register=True)
    record = to_record(parse_board(BOARD, "departures")[0], SLOT)
    message = encoder.encode(record, schema=SCHEMA)
    assert message["content_type"] == "avro/binary+a1b2c3"
    assert registry.registered == ["de.railpulse.v1.TrainEvent"]
    # Plain Avro body, no header bytes: exactly what Spark's from_avro reads.
    reader = avro.io.DatumReader(avro.schema.parse(schema_json()))
    decoded = reader.read(avro.io.BinaryDecoder(io.BytesIO(message["content"])))
    assert decoded["journey_id"] == record["journey_id"]
    assert decoded["effective_utc"] == record["effective_utc"]


def test_partitioning_is_stable_and_keeps_a_journey_together():
    assert partition_for("20261215-a1b2c3", 4) == partition_for("20261215-a1b2c3", 4)
    rows = [{"journey_id": j} for j in ["a", "b", "a", "c", "a"]]
    groups = group_by_partition(rows, 4)
    assert sum(len(g) for g in groups.values()) == 5
    assert len([g for g in groups.values() if {"journey_id": "a"} in g]) == 1


def test_publish_sends_each_event_once_per_slot():
    publisher, store = MemoryPublisher(), MemoryStore()
    m = publish_boards([("departures", BOARD), ("departures", BOARD)], SLOT, publisher, store)
    assert m.requested == m.landed == len(parse_board(BOARD, "departures"))
    assert len({r["event_id"] for r in publisher.sent}) == len(publisher.sent)


def test_publish_failure_is_dead_lettered_not_raised():
    store = MemoryStore()
    m = publish_boards([("departures", BOARD)], SLOT, MemoryPublisher(fail=True), store)
    assert m.failed == m.requested > 0
    dead = [p for p in store.files if p.startswith("landing/_deadletter/eventhubs/")]
    assert len(dead) == 1
    assert "event hubs unavailable" in json.loads(store.files[dead[0]])["error"]
