"""Laptop entry point: ``python -m railpulse.claims simulate|extract``.

Runs next to the "on-prem" database and writes to raw as the signed-in Azure CLI user
(``az login``). Inside local Airflow there is no ``az``: there it uses the short-lived
user delegation SAS from RAW_SAS_TOKEN (``make airflow-env``). Account keys stay disabled.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
from dataclasses import asdict

import psycopg
from azure.core.credentials import AzureSasCredential, TokenCredential
from azure.identity import AzureCliCredential

from railpulse.claims import extract, simulate
from railpulse.claims.db import conninfo
from railpulse.ingest.store import BlobRawStore


def raw_credential() -> TokenCredential | AzureSasCredential:
    """The SAS when Airflow provides one, otherwise your Azure CLI login."""
    sas = os.environ.get("RAW_SAS_TOKEN", "").strip()
    return AzureSasCredential(sas) if sas else AzureCliCredential()


def main() -> None:
    """Parse the command and run it."""
    parser = argparse.ArgumentParser(prog="python -m railpulse.claims")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sim = sub.add_parser("simulate", help="claims for recent real delays, then move claims along")
    sim.add_argument("--hours", type=int, default=6, help="look back this many hours of arrivals")
    sim.add_argument("--seed", type=int, default=None, help="repeatable run")
    sub.add_parser("extract", help="land new change-table rows in raw")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    logging.getLogger("azure").setLevel(logging.WARNING)
    # autocommit: each `with conn.transaction()` is a real transaction, so the CDC lock is short
    store = BlobRawStore(os.environ["LAKE_ACCOUNT"], "raw", raw_credential())

    if args.cmd == "simulate":
        with psycopg.connect(conninfo("owner"), autocommit=True) as conn:
            result: object = simulate.run(conn, store, hours=args.hours, seed=args.seed)
    else:
        with psycopg.connect(conninfo("cdc"), autocommit=True) as conn:
            result = asdict(extract.extract_changes(conn, store))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
