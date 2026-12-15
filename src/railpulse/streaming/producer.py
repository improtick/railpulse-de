"""Publish board events to Event Hubs, Avro-encoded against the Schema Registry.

Partitioning: we hash ``journey_id`` to a partition ourselves, so every version of one
journey lands in the same partition (ordered) while batches stay large (one per partition).
"""

from __future__ import annotations

import hashlib
import logging
from collections import defaultdict
from collections.abc import Iterable
from typing import Any, Protocol

from azure.core.credentials import TokenCredential
from azure.eventhub import EventData, EventHubProducerClient
from azure.schemaregistry import SchemaRegistryClient
from azure.schemaregistry.encoder.avroencoder import AvroEncoder

from railpulse.streaming.contract import SCHEMA

log = logging.getLogger(__name__)

EVENTHUB = "train-changes"
SCHEMA_GROUP = "rpde-contracts"


class Publisher(Protocol):
    """Anything that can send contract records; returns how many were sent."""

    def publish(self, records: list[dict[str, Any]]) -> int:
        """Send ``records``."""
        ...


def partition_for(journey_id: str, partitions: int) -> int:
    """Stable partition per journey (Python's ``hash`` changes per process, sha1 does not)."""
    return (
        int(hashlib.sha1(journey_id.encode(), usedforsecurity=False).hexdigest(), 16) % partitions
    )


def group_by_partition(
    records: Iterable[dict[str, Any]], partitions: int
) -> dict[int, list[dict[str, Any]]]:
    """Records per partition, order kept inside each partition."""
    groups: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        groups[partition_for(r["journey_id"], partitions)].append(r)
    return dict(groups)


class EventHubPublisher:
    """AMQP producer with the Function's managed identity.

    The encoder sets the content type ``avro/binary+<schema id>``; Kafka consumers receive
    it as the ``content-type`` header.
    """

    def __init__(self, fqdn: str, credential: TokenCredential, eventhub: str = EVENTHUB) -> None:
        """Create clients; the schema is registered (or looked up) on first use and cached."""
        self._producer = EventHubProducerClient(fqdn, eventhub, credential)
        registry = SchemaRegistryClient(fqdn, credential)
        self._encoder = AvroEncoder(client=registry, group_name=SCHEMA_GROUP, auto_register=True)

    def publish(self, records: list[dict[str, Any]]) -> int:
        """Send every record; raises if Event Hubs or the registry refuses."""
        partitions = len(self._producer.get_partition_ids())
        sent = 0
        for partition, rows in group_by_partition(records, partitions).items():
            batch = self._producer.create_batch(partition_id=str(partition))
            for r in rows:
                event = self._encoder.encode(r, schema=SCHEMA, message_type=EventData)
                event.message_id = r["event_id"]
                try:
                    batch.add(event)
                except ValueError:  # batch full: send it and start the next one
                    self._producer.send_batch(batch)
                    sent += len(batch)
                    batch = self._producer.create_batch(partition_id=str(partition))
                    batch.add(event)
            self._producer.send_batch(batch)
            sent += len(batch)
        return sent

    def close(self) -> None:
        """Close both clients."""
        self._producer.close()
        self._encoder.close()


class MemoryPublisher:
    """Collects records for tests."""

    def __init__(self, fail: bool = False) -> None:
        """``fail`` simulates Event Hubs being down."""
        self.sent: list[dict[str, Any]] = []
        self._fail = fail

    def publish(self, records: list[dict[str, Any]]) -> int:
        """Keep the records, or raise like a broken connection."""
        if self._fail:
            raise ConnectionError("event hubs unavailable")
        self.sent.extend(records)
        return len(records)
