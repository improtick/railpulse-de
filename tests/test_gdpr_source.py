"""Erasure and retention against a real Postgres: runs when the claims container is up."""

import json
import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")

from railpulse.claims.db import conninfo  # noqa: E402
from railpulse.claims.extract import extract_changes  # noqa: E402
from railpulse.gdpr.erase import apply_retention, erase_customer  # noqa: E402
from railpulse.gdpr.request import PREFIX, ErasureRequest  # noqa: E402
from railpulse.gdpr.source import anonymise_customer, expired_customers  # noqa: E402
from railpulse.ingest.store import MemoryStore  # noqa: E402

SCHEMA = Path(__file__).parents[1] / "docker/claims/init/01_schema.sql"


def _reachable() -> bool:
    if not os.environ.get("CLAIMS_DB_PASSWORD"):
        return False
    try:
        psycopg.connect(conninfo("owner"), connect_timeout=2).close()
    except psycopg.OperationalError:
        return False
    return True


pytestmark = pytest.mark.skipif(not _reachable(), reason="claims Postgres not running")


@pytest.fixture
def dbs(monkeypatch) -> Iterator[tuple[str, str]]:
    """A throw-away database with the real schema; the dev data is never touched."""
    name = f"claims_test_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(conninfo("owner"), autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE {name}")
    monkeypatch.setenv("CLAIMS_DB_NAME", name)
    with psycopg.connect(conninfo("owner"), autocommit=True) as conn:
        conn.execute(SCHEMA.read_text())
        conn.execute("GRANT USAGE ON SCHEMA claims TO cdc_reader")
        conn.execute("GRANT SELECT, MAINTAIN ON claims.change_log TO cdc_reader")
    yield conninfo("owner"), conninfo("cdc")
    monkeypatch.delenv("CLAIMS_DB_NAME")
    with psycopg.connect(conninfo("owner"), autocommit=True) as admin:
        admin.execute(f"DROP DATABASE {name} WITH (FORCE)")


def _customer_with_claim(conn, email: str, status: str = "paid") -> int:
    cid = conn.execute(
        "INSERT INTO claims.customer (full_name, email, iban, postcode) "
        "VALUES ('Jürgen Groß', %s, 'DE89370400440532013000', '60311') RETURNING customer_id",
        (email,),
    ).fetchone()[0]
    tid = conn.execute(
        "INSERT INTO claims.ticket (customer_id, journey_id, train_category, train_number, "
        "from_eva, to_eva, planned_arrival, price_eur, travel_class) "
        "VALUES (%s, 'j1', 'ICE', '123', '8000105', '8000261', now(), 79.90, 2) "
        "RETURNING ticket_id",
        (cid,),
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO claims.claim (ticket_id, reported_delay_min, status) VALUES (%s, 75, %s)",
        (tid, status),
    )
    return cid


def test_erasure_end_to_end(dbs):
    owner_info, cdc_info = dbs
    store = MemoryStore()
    with (
        psycopg.connect(owner_info, autocommit=True) as owner,
        psycopg.connect(cdc_info, autocommit=True) as cdc,
    ):
        anna = _customer_with_claim(owner, "anna@example.com")
        ben = _customer_with_claim(owner, "ben@example.com")
        owner.execute(
            "UPDATE claims.customer SET postcode = '10115' WHERE customer_id = %s", (anna,)
        )
        extract_changes(cdc, store)  # Anna's personal rows are now in raw

        result = erase_customer(owner, cdc, store, anna)

        # source: anonymised, tickets and claims kept, older CDC rows gone
        email, iban, name = owner.execute(
            "SELECT email, iban, full_name FROM claims.customer WHERE customer_id = %s", (anna,)
        ).fetchone()
        assert (email, iban, name) == (f"customer-{anna}@erased.invalid", "erased", "erased")
        assert (
            owner.execute(
                "SELECT count(*) FROM claims.ticket WHERE customer_id = %s", (anna,)
            ).fetchone()[0]
            == 1
        )
        logged = owner.execute(
            "SELECT change_id, row_data FROM claims.change_log "
            "WHERE table_name = 'customer' AND pk = %s",
            (anna,),
        ).fetchall()
        assert [r[0] for r in logged] == [result["keep_from_change_id"]]
        assert logged[0][1]["email"].endswith("@erased.invalid")

    # raw: no trace of Anna's e-mail or IBAN, Ben untouched, one request file
    landed = b"".join(v for k, v in store.files.items() if "/claims/changes/" in k)
    assert b"anna@example.com" not in landed
    assert b"ben@example.com" in landed
    assert result["raw_rows_removed"] == 2  # insert + postcode update
    requests = [k for k in store.files if k.startswith(PREFIX)]
    assert len(requests) == 1
    r = ErasureRequest.from_json(store.files[requests[0]])
    assert (r.customer_id, r.reason) == (anna, "request")
    keep = json.loads(store.files[requests[0]])["keep_from_change_id"]
    assert keep == result["keep_from_change_id"]
    assert ben != anna


def test_anonymise_twice_is_idempotent(dbs):
    owner_info, _ = dbs
    with psycopg.connect(owner_info, autocommit=True) as owner:
        cid = _customer_with_claim(owner, "lea@example.com")
        first = anonymise_customer(owner, cid)
        assert anonymise_customer(owner, cid) == first
        with pytest.raises(LookupError):
            anonymise_customer(owner, 999_999)


def test_retention_skips_recent_open_and_erased(dbs):
    owner_info, cdc_info = dbs
    store = MemoryStore()
    with (
        psycopg.connect(owner_info, autocommit=True) as owner,
        psycopg.connect(cdc_info, autocommit=True) as cdc,
    ):
        recent = _customer_with_claim(owner, "recent@example.com")
        old = _customer_with_claim(owner, "old@example.com")
        old_open = _customer_with_claim(owner, "open@example.com", status="submitted")
        now = datetime.now(UTC)
        later = now + timedelta(days=4 * 365)  # four years on, everyone is past 3 years
        assert expired_customers(owner, later) == [recent, old]  # never with an open claim
        assert expired_customers(owner, now) == []

        dry = apply_retention(owner, cdc, store, later, dry_run=True)
        assert dry == {"due": [recent, old], "erased": []} and not store.files

        done = apply_retention(owner, cdc, store, later)
        assert len(done["erased"]) == 2
        assert expired_customers(owner, later) == []  # anonymised customers are not due again
        assert old_open not in done["due"]
