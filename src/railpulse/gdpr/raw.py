"""Erasure in the raw zone: remove a customer's personal rows from the landed CDC files.

A JSONL file is rewritten without the customer's rows below the kept change id; every
other line stays byte for byte. Auto Loader does not load a changed file again
(``cloudFiles.allowOverwrites`` is off), and a replay from raw now rebuilds bronze
without the person.
"""

from __future__ import annotations

import json
import re

from railpulse.claims.extract import PREFIX
from railpulse.ingest.store import RawStore

_RANGE = re.compile(r"changes_(\d{12})_(\d{12})\.jsonl$")


def _is_personal(line: bytes, customer_id: int, keep_from: int) -> bool:
    if not line.strip():
        return False
    row = json.loads(line)
    return (
        row.get("table_name") == "customer"
        and int(row.get("pk", -1)) == customer_id
        and int(row.get("change_id", keep_from)) < keep_from
    )


def scrub_jsonl(data: bytes, customer_id: int, keep_from: int) -> tuple[bytes, int]:
    """The file without the customer's personal rows, and how many rows were removed."""
    kept, removed = [], 0
    for line in data.splitlines(keepends=True):
        if _is_personal(line, customer_id, keep_from):
            removed += 1
        else:
            kept.append(line)
    return b"".join(kept), removed


def scrub_raw(store: RawStore, customer_id: int, keep_from: int) -> dict[str, int]:
    """Rewrite every landed change file that holds the customer's personal rows."""
    files = rows = 0
    for path in store.list_paths(PREFIX):
        m = _RANGE.search(path)
        if not m or int(m.group(1)) >= keep_from:  # a file starting at keep_from or later
            continue  # cannot hold an older change
        data, removed = scrub_jsonl(store.read(path), customer_id, keep_from)
        if removed:
            store.write(path, data)
            files += 1
            rows += removed
    return {"raw_files_rewritten": files, "raw_rows_removed": rows}
