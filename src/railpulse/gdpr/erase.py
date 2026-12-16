"""The laptop side of an erasure: source database, then raw files, then the request.

Order matters. The source is anonymised first, so no later extract can land the old
rows again; the anonymised row is landed at once, so the next bronze load brings it;
then the raw files are scrubbed (also any file a parallel extract just landed); last,
the request tells every Databricks catalog to erase bronze, silver and gold.
"""

from __future__ import annotations

from datetime import datetime

import psycopg

from railpulse.claims.extract import extract_changes
from railpulse.gdpr.raw import scrub_raw
from railpulse.gdpr.request import ErasureRequest, Reason
from railpulse.gdpr.source import RETENTION_YEARS, anonymise_customer, expired_customers
from railpulse.ingest.store import RawStore


def erase_customer(
    owner: psycopg.Connection,
    cdc: psycopg.Connection,
    store: RawStore,
    customer_id: int,
    reason: Reason = "request",
) -> dict[str, object]:
    """Erase one customer in the source and in raw, and hand over to Databricks."""
    keep_from = anonymise_customer(owner, customer_id)
    landed = extract_changes(cdc, store)
    scrubbed = scrub_raw(store, customer_id, keep_from)
    request = ErasureRequest.new(customer_id, keep_from, reason)
    store.write(request.path(), request.to_json())
    return {
        "request_id": request.request_id,
        "customer_id": customer_id,
        "keep_from_change_id": keep_from,
        "change_files_landed": landed.landed,
        **scrubbed,
        "request_file": request.path(),
    }


def apply_retention(
    owner: psycopg.Connection,
    cdc: psycopg.Connection,
    store: RawStore,
    now: datetime,
    years: int = RETENTION_YEARS,
    dry_run: bool = False,
) -> dict[str, object]:
    """Erase every customer past the retention period (Löschkonzept)."""
    due = expired_customers(owner, now, years)
    if dry_run:
        return {"due": due, "erased": []}
    erased = [erase_customer(owner, cdc, store, c, "retention")["request_id"] for c in due]
    return {"due": due, "erased": erased}
