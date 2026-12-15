"""Pure profiling functions: a DataFrame in, a Markdown section out."""

from __future__ import annotations

from dataclasses import dataclass, field

import polars as pl


@dataclass(frozen=True, slots=True)
class ColumnProfile:
    """Completeness, cardinality and range for one column."""

    name: str
    dtype: str
    nulls: int
    null_pct: float
    distinct: int
    minimum: str
    maximum: str
    non_ascii: int  # umlauts and ß show up here; proves the encoding survived


@dataclass(slots=True)
class DatasetProfile:
    """Everything we learned about one source sample."""

    name: str
    rows: int
    key: list[str]
    duplicate_keys: int
    columns: list[ColumnProfile]
    notes: list[str] = field(default_factory=list)


def _fmt(value: object) -> str:
    text = "" if value is None else str(value)
    return text if len(text) <= 30 else text[:27] + "..."


def profile_frame(df: pl.DataFrame, name: str, key: list[str]) -> DatasetProfile:
    """Profile every column and count duplicate business keys."""
    columns: list[ColumnProfile] = []
    for col in df.columns:
        s = df[col]
        sortable = s.dtype != pl.Object and not isinstance(s.dtype, pl.List | pl.Struct)
        non_ascii = 0
        if s.dtype == pl.String:
            non_ascii = int(s.str.contains(r"[^\x00-\x7F]").sum() or 0)
        nulls = s.null_count()
        columns.append(
            ColumnProfile(
                name=col,
                dtype=str(s.dtype),
                nulls=nulls,
                null_pct=round(100 * nulls / len(s), 2) if len(s) else 0.0,
                distinct=s.n_unique(),
                minimum=_fmt(s.drop_nulls().min()) if sortable and len(s) > nulls else "",
                maximum=_fmt(s.drop_nulls().max()) if sortable and len(s) > nulls else "",
                non_ascii=non_ascii,
            )
        )
    dupes = int(df.select(key).is_duplicated().sum()) if key else 0
    return DatasetProfile(name, df.height, key, dupes, columns)


def to_markdown(p: DatasetProfile) -> str:
    """Render one profile as a Markdown section."""
    key = ", ".join(p.key) or "none"
    lines = [
        f"## {p.name}",
        "",
        f"Rows: **{p.rows:,}** · key: `{key}` · rows sharing a key: **{p.duplicate_keys:,}**",
        "",
        "| column | type | nulls | null % | distinct | min | max | non-ASCII |",
        "|---|---|---:|---:|---:|---|---|---:|",
    ]
    for c in p.columns:
        lines.append(
            f"| {c.name} | {c.dtype} | {c.nulls:,} | {c.null_pct} | {c.distinct:,} "
            f"| {c.minimum} | {c.maximum} | {c.non_ascii:,} |"
        )
    if p.notes:
        lines += ["", "Findings:", ""] + [f"- {n}" for n in p.notes]
    return "\n".join(lines) + "\n"
