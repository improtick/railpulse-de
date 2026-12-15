"""CDC against a real Postgres: runs when the claims container is up (make claims-up)."""

import json
import os
import threading
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")

from railpulse.claims.db import conninfo  # noqa: E402
from railpulse.claims.extract import extract_changes, high_water_mark  # noqa: E402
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


def _customer(conn) -> int:
    row = conn.execute(
        "INSERT INTO claims.customer (full_name, email, iban, postcode) "
        "VALUES ('Anna Müller', %s, 'DE89370400440532013000', '60311') RETURNING customer_id",
        (f"{uuid.uuid4().hex}@example.com",),
    ).fetchone()
    return row[0]


def _landed(store: MemoryStore) -> list[dict]:
    lines = []
    for p in store.list_paths("landing/claims/changes/"):
        lines += [json.loads(x) for x in store.read(p).decode().splitlines()]
    return lines


def test_inserts_updates_deletes_land_once_in_order(dbs):
    owner, cdc = dbs
    store = MemoryStore()
    with psycopg.connect(owner, autocommit=True) as conn:
        cid = _customer(conn)
        conn.execute("UPDATE claims.customer SET postcode = '10115' WHERE customer_id = %s", (cid,))
        conn.execute("DELETE FROM claims.customer WHERE customer_id = %s", (cid,))
    with psycopg.connect(cdc, autocommit=True) as conn:
        first = extract_changes(conn, store)
        again = extract_changes(conn, store)  # nothing new: no file, no duplicate
    rows = _landed(store)
    assert [r["op"] for r in rows] == ["I", "U", "D"]
    assert rows[1]["row_data"]["postcode"] == "10115"
    assert rows[2]["row_data"]["full_name"] == "Anna Müller"  # deletes carry the old row
    assert (first.requested, again.requested) == (3, 0)
    assert high_water_mark(store) == rows[-1]["change_id"]


def test_reader_cannot_see_personal_data(dbs):
    _, cdc = dbs
    with psycopg.connect(cdc) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT * FROM claims.customer")


def test_late_commit_is_not_skipped(dbs):
    """Id 1 commits after id 2: the lock makes the extract wait instead of skipping id 1."""
    owner, cdc = dbs
    store = MemoryStore()
    slow = psycopg.connect(owner)  # transaction stays open
    _customer(slow)  # takes the lower change_id, not committed yet
    with psycopg.connect(owner, autocommit=True) as fast:
        _customer(fast)  # higher change_id, committed first

    def run_extract() -> None:
        with psycopg.connect(cdc, autocommit=True) as conn:
            extract_changes(conn, store)

    t = threading.Thread(target=run_extract)
    t.start()
    time.sleep(0.5)  # the extract is now waiting on the lock
    slow.commit()
    slow.close()
    t.join(timeout=10)
    assert sorted(r["change_id"] for r in _landed(store)) == [1, 2]


def test_batches_split_into_ordered_files(dbs):
    owner, cdc = dbs
    store = MemoryStore()
    with psycopg.connect(owner, autocommit=True) as conn:
        for _ in range(5):
            _customer(conn)
    with psycopg.connect(cdc, autocommit=True) as conn:
        extract_changes(conn, store, batch=2)
    names = [p.rsplit("/", 1)[1] for p in store.list_paths("landing/claims/changes/")]
    assert names == [
        "changes_000000000001_000000000002.jsonl",
        "changes_000000000003_000000000004.jsonl",
        "changes_000000000005_000000000005.jsonl",
    ]
