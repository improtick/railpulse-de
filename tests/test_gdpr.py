"""GDPR erasure: request files, raw scrubbing and the Databricks statements (no Spark)."""

import json
from datetime import UTC, datetime

import pytest

from railpulse.claims.extract import change_path
from railpulse.gdpr import lakehouse
from railpulse.gdpr.raw import scrub_jsonl, scrub_raw
from railpulse.gdpr.request import PREFIX, ErasureRequest
from railpulse.ingest.store import MemoryStore


def _line(change_id: int, table: str, pk: int, **row: object) -> bytes:
    rec = {"change_id": change_id, "table_name": table, "op": "U", "pk": pk, "row_data": row}
    return (json.dumps(rec, ensure_ascii=False) + "\n").encode()


ANNA = _line(1, "customer", 7, email="anna@example.com", iban="DE89", full_name="Anna Müller")
BEN = _line(2, "customer", 8, email="ben@example.com", iban="DE12", full_name="Ben Groß")
TICKET = _line(3, "ticket", 30, customer_id=7, price_eur=59.9)
ANNA_ERASED = _line(9, "customer", 7, email="customer-7@erased.invalid", iban="erased")


def test_scrub_removes_only_the_persons_older_rows():
    data, removed = scrub_jsonl(ANNA + BEN + TICKET + ANNA_ERASED, customer_id=7, keep_from=9)
    assert removed == 1
    assert data == BEN + TICKET + ANNA_ERASED  # other lines byte for byte, umlauts included


def test_scrub_without_a_match_changes_nothing():
    data, removed = scrub_jsonl(BEN + TICKET, customer_id=7, keep_from=9)
    assert (data, removed) == (BEN + TICKET, 0)


def test_scrub_raw_rewrites_only_affected_files():
    store = MemoryStore()
    ts = datetime(2026, 12, 15, tzinfo=UTC)
    old, other, new = change_path(ts, 1, 3), change_path(ts, 4, 5), change_path(ts, 9, 9)
    store.write(old, ANNA + BEN + TICKET)
    store.write(other, _line(4, "claim", 1) + _line(5, "claim", 2))
    store.write(new, ANNA_ERASED)
    before = dict(store.files)

    result = scrub_raw(store, customer_id=7, keep_from=9)

    assert result == {"raw_files_rewritten": 1, "raw_rows_removed": 1}
    assert store.files[old] == BEN + TICKET
    assert store.files[other] == before[other]
    assert store.files[new] == ANNA_ERASED  # starts at keep_from: never read
    assert scrub_raw(store, customer_id=7, keep_from=9)["raw_rows_removed"] == 0  # idempotent


def test_request_round_trip_and_path():
    r = ErasureRequest.new(customer_id=7, keep_from_change_id=9, reason="request")
    assert ErasureRequest.from_json(r.to_json()) == r
    assert r.path().startswith(PREFIX) and r.path().endswith(f"_{r.request_id}.json")
    assert b"@" not in r.to_json()  # an internal id only, no contact data


def test_read_requests_oldest_first_and_pending(tmp_path):
    a = ErasureRequest("a", 1, 5, "request", "2026-12-17T10:00:00+00:00")
    b = ErasureRequest("b", 2, 6, "retention", "2026-12-17T11:00:00+00:00")
    for r in (b, a):
        (tmp_path / r.path().removeprefix(PREFIX)).write_bytes(r.to_json())
    found = lakehouse.read_requests(str(tmp_path))
    assert [r.request_id for r in found] == ["a", "b"]
    assert lakehouse.pending(found, {"a"}) == [b]
    assert lakehouse.read_requests(str(tmp_path / "missing")) == []


def test_erase_statements_cover_every_pii_table():
    r = ErasureRequest("a", 7, 9, "request", "2026-12-17T10:00:00+00:00")
    stmts = dict(lakehouse.erase_statements("rpde_dev", r))
    assert list(stmts) == list(lakehouse.PII_TABLES)  # gold first, bronze last
    assert "pk = 7 AND change_id < 9" in stmts["bronze.claims_changes"]
    assert "'|', '7'" in stmts["gold.dim_customer"]  # same key formula as dbt
    assert all(s.startswith("DELETE FROM rpde_dev.") for s in stmts.values())


@pytest.mark.parametrize("bad", ["rpde_dev; DROP TABLE x", "Rpde", "a.b", ""])
def test_catalog_name_is_checked(bad):
    with pytest.raises(ValueError):
        lakehouse.checked(bad)
