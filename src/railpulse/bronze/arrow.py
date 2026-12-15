"""Parquet files that Spark on Databricks cannot read, read with pyarrow instead.

The history files store timestamps as ``TIMESTAMP(NANOS)``. Databricks refuses that type in
any Spark read (and serverless cannot set ``spark.sql.legacy.parquet.nanosAsLong``), so the
files arrive as ``binaryFile`` rows and pyarrow streams them out in record batches.
Every timestamp lands as BIGINT epoch nanoseconds: the exact source value; silver converts.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

BATCH_ROWS = 100_000  # bounds Python memory per batch, whatever the file size


def _target(t: pa.DataType) -> pa.DataType:
    """Arrow type the column is cast to; it matches the Spark type in ``_SPARK``."""
    if pa.types.is_dictionary(t):
        return _target(t.value_type)
    if pa.types.is_timestamp(t):
        return pa.int64()
    widen = {pa.uint8(): pa.int16(), pa.uint16(): pa.int32(), pa.uint32(): pa.int64(),
             pa.large_string(): pa.string(), pa.large_binary(): pa.binary()}  # fmt: skip
    return widen.get(t, t)


_SPARK = {
    pa.int8(): "TINYINT", pa.int16(): "SMALLINT", pa.int32(): "INT", pa.int64(): "BIGINT",
    pa.float32(): "FLOAT", pa.float64(): "DOUBLE", pa.bool_(): "BOOLEAN",
    pa.string(): "STRING", pa.binary(): "BINARY", pa.date32(): "DATE",
}  # fmt: skip


def _spark_type(t: pa.DataType) -> str:
    target = _target(t)
    if pa.types.is_decimal(target):
        return f"DECIMAL({target.precision},{target.scale})"
    if target not in _SPARK:
        raise TypeError(f"no Spark type mapped for Parquet type {t}")
    return _SPARK[target]


def file_columns(folder: str) -> dict[str, pa.DataType]:
    """Union of the columns in every file footer (first file wins); footers only, so cheap.

    A new column in a later month appears here on the next run by itself.
    """
    cols: dict[str, pa.DataType] = {}
    for f in sorted(Path(folder).rglob("*.parquet")):
        for field in pq.read_schema(f):
            cols.setdefault(field.name, _target(field.type))
    if not cols:
        raise FileNotFoundError(f"no parquet files under {folder}")
    return cols


def spark_ddl(cols: dict[str, pa.DataType]) -> str:
    """The same columns as Spark DDL."""
    return ", ".join(f"`{name}` {_spark_type(t)}" for name, t in cols.items())


def _cast(arr: pa.ChunkedArray | pa.Array, target: pa.DataType) -> pa.Array:
    if pa.types.is_dictionary(arr.type):
        arr = arr.dictionary_decode()
    if pa.types.is_timestamp(arr.type):
        arr = arr.cast(pa.timestamp("ns"))  # same unit for every file, then epoch nanos
    return arr.cast(target)


def map_parquet(
    cols: dict[str, pa.DataType], batches: Iterator[pa.RecordBatch]
) -> Iterator[pa.RecordBatch]:
    """``mapInArrow`` body: each input row is one file (path, modified, content)."""
    names = ["_source_file", "_file_modified_ts", *cols, "_quarantine_reason", "_payload"]
    for batch in batches:
        modified_type = batch.schema.field("modified").type
        for path, modified, content in zip(
            batch.column("path"), batch.column("modified"), batch.column("content"), strict=True
        ):
            try:
                parquet = pq.ParquetFile(pa.BufferReader(content.as_buffer()))
            except Exception as exc:  # noqa: BLE001 - a broken file is quarantined, not fatal
                arrays = [pa.array([path.as_py()]), pa.array([modified.as_py()], modified_type)]
                arrays += [pa.nulls(1, t) for t in cols.values()]
                arrays += [pa.array([f"unreadable parquet: {exc!r}"]), pa.array([path.as_py()])]
                yield pa.RecordBatch.from_arrays(arrays, names=names)
                continue
            for rb in parquet.iter_batches(batch_size=BATCH_ROWS):
                n = rb.num_rows
                arrays = [
                    pa.array([path.as_py()] * n, pa.string()),
                    pa.array([modified.as_py()] * n, modified_type),
                ]
                arrays += [
                    _cast(rb.column(name), t) if name in rb.schema.names else pa.nulls(n, t)
                    for name, t in cols.items()
                ]
                arrays += [pa.nulls(n, pa.string()), pa.nulls(n, pa.string())]
                yield pa.RecordBatch.from_arrays(arrays, names=names)
