"""Laptop entry point: ``python -m railpulse.gdpr erase|retention``.

Runs next to the claims database, like ``railpulse.claims`` (same logins and raw access).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
from datetime import UTC, datetime

import psycopg

from railpulse.claims.__main__ import raw_credential
from railpulse.claims.db import conninfo
from railpulse.gdpr.erase import apply_retention, erase_customer
from railpulse.gdpr.source import RETENTION_YEARS
from railpulse.ingest.store import BlobRawStore


def main() -> None:
    """Parse the command and run it."""
    parser = argparse.ArgumentParser(prog="python -m railpulse.gdpr")
    sub = parser.add_subparsers(dest="cmd", required=True)
    erase = sub.add_parser("erase", help="right to erasure (Art. 17) for one customer")
    erase.add_argument("--customer-id", type=int, required=True)
    keep = sub.add_parser("retention", help="erase customers past the retention period")
    keep.add_argument("--years", type=int, default=RETENTION_YEARS)
    keep.add_argument("--dry-run", action="store_true", help="only list who is due")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    logging.getLogger("azure").setLevel(logging.WARNING)
    store = BlobRawStore(os.environ["LAKE_ACCOUNT"], "raw", raw_credential())
    with (
        psycopg.connect(conninfo("owner"), autocommit=True) as owner,
        psycopg.connect(conninfo("cdc"), autocommit=True) as cdc,
    ):
        if args.cmd == "erase":
            result = erase_customer(owner, cdc, store, args.customer_id)
        else:
            now = datetime.now(UTC)
            result = apply_retention(owner, cdc, store, now, args.years, args.dry_run)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
