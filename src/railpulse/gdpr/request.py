"""An erasure request: the hand-over from the laptop side to every Databricks catalog.

The laptop side (source database and raw files) writes one small JSON file per request to
the landing volume. The Databricks job of each environment carries it out in its own
catalog and logs it in ``ops.erasure_log``, so a request is done once per catalog.
The file holds only the internal customer id, never a name, e-mail or IBAN.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Literal

from railpulse.ingest.jobs import ROOT

PREFIX = f"{ROOT}/gdpr/requests/"
Reason = Literal["request", "retention"]


@dataclass(frozen=True, slots=True)
class ErasureRequest:
    """Erase one customer's personal data everywhere."""

    request_id: str
    customer_id: int
    # CDC rows of this customer below this change id hold personal data; the row at this id
    # is the anonymised state, so silver keeps a customer for the tickets to point at.
    keep_from_change_id: int
    reason: Reason
    received_utc: str

    @classmethod
    def new(cls, customer_id: int, keep_from_change_id: int, reason: Reason) -> ErasureRequest:
        """A request with a fresh id, received now."""
        return cls(
            request_id=uuid.uuid4().hex,
            customer_id=customer_id,
            keep_from_change_id=keep_from_change_id,
            reason=reason,
            received_utc=datetime.now(UTC).isoformat(timespec="seconds"),
        )

    def path(self) -> str:
        """``landing/gdpr/requests/<received>_<id>.json``: sorts in arrival order."""
        stamp = datetime.fromisoformat(self.received_utc).strftime("%Y%m%dT%H%M%SZ")
        return f"{PREFIX}{stamp}_{self.request_id}.json"

    def to_json(self) -> bytes:
        """The file content."""
        return json.dumps(asdict(self)).encode()

    @classmethod
    def from_json(cls, data: bytes | str) -> ErasureRequest:
        """Parse a request file; unknown fields are an error, so a bad file fails loudly."""
        raw = json.loads(data)
        return cls(
            request_id=str(raw["request_id"]),
            customer_id=int(raw["customer_id"]),
            keep_from_change_id=int(raw["keep_from_change_id"]),
            reason=raw["reason"],
            received_utc=str(raw["received_utc"]),
        )
