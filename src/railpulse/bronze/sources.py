"""What each raw source looks like to Auto Loader, and when a row goes to quarantine.

One spec per landing folder. JSON uses Auto Loader schema inference and evolution; files
Spark cannot read itself (zipped DWD files, the station CSV with changing encodings,
Parquet with nanosecond timestamps) are read as ``binaryFile`` and parsed in Python
(``parsers.py``, ``arrow.py``).
"""

from __future__ import annotations

from dataclasses import dataclass, field

LANDING = "/Volumes/rpde_raw/landing/raw"


@dataclass(frozen=True, slots=True)
class Spec:
    """One Auto Loader stream: a landing folder into one bronze table."""

    name: str  # also the checkpoint folder and the quarantine ``source`` value
    folder: str  # under the landing volume
    fmt: str  # json, parquet or binaryFile
    table: str  # schema.table inside the environment catalog
    glob: str = "*"
    options: dict[str, str] = field(default_factory=dict)
    schema_hints: str = ""
    parser: str = ""  # binaryFile only: a parser in ``parsers.PARSERS``, or "parquet"
    # SQL boolean expression -> reason. The first true rule sends the row to quarantine.
    rules: tuple[tuple[str, str], ...] = ()


RUN_HINTS = (
    "source STRING, slot_utc TIMESTAMP, started_at_utc TIMESTAMP, finished_at_utc TIMESTAMP, "
    "requested INT, landed INT, skipped INT, failed INT, bytes_landed BIGINT, notes ARRAY<STRING>"
)

SPECS: dict[str, Spec] = {
    s.name: s
    for s in (
        # One stream per kind: arrivals and departures arrive as differently named arrays,
        # and each stream explodes its own array into one row per event.
        *(
            Spec(
                name=f"openboards_{kind}",
                folder=f"openboards/{kind}",
                fmt="json",
                table="bronze.openboards_events",
                glob="*.json",
                options={
                    "multiLine": "true",
                    "cloudFiles.maxFilesPerTrigger": "10000",
                    # without types Auto Loader makes every top-level object a JSON string;
                    # we need the arrays as structs to explode them (mismatches are rescued)
                    "cloudFiles.inferColumnTypes": "true",
                },
                rules=(
                    ("journeyId IS NULL OR evaNumber IS NULL", "missing journeyId or evaNumber"),
                    ("timeSchedule IS NULL", "missing timeSchedule"),
                ),
            )
            for kind in ("arrivals", "departures")
        ),
        Spec(
            name="claims_changes",
            folder="claims/changes",
            fmt="json",
            table="bronze.claims_changes",
            glob="*.jsonl",
            # row_data differs per table: keep it as JSON text, silver parses it per table.
            schema_hints=(
                "change_id BIGINT, table_name STRING, op STRING, pk BIGINT, row_data STRING, "
                "changed_at TIMESTAMP, tx_id STRING"
            ),
            rules=(
                ("change_id IS NULL OR pk IS NULL", "missing change_id or pk"),
                ("op NOT IN ('I', 'U', 'D') OR op IS NULL", "unknown op"),
                ("table_name NOT IN ('customer', 'ticket', 'claim')", "unknown table"),
            ),
        ),
        Spec(
            name="history",
            folder="history",
            # Databricks refuses Parquet nanosecond timestamps in any Spark read, so the files
            # come in as bytes and pyarrow reads them (``arrow.map_parquet``).
            fmt="binaryFile",
            table="bronze.history_stops",
            glob="*.parquet",
            parser="parquet",
            options={"cloudFiles.maxFilesPerTrigger": "1"},  # one month (~14M rows) per batch
        ),
        Spec(
            name="stations",
            folder="stations",
            fmt="binaryFile",
            table="bronze.stations",
            glob="*.[cC][sS][vV]",
            parser="stations",
        ),
        Spec(
            name="dwd_observations",
            folder="dwd",
            fmt="binaryFile",
            table="bronze.dwd_observations",
            glob="*.zip",
            parser="dwd_zip",
        ),
        Spec(
            name="dwd_stations",
            folder="dwd",
            fmt="binaryFile",
            table="bronze.dwd_stations",
            glob="*Beschreibung_Stationen.txt",
            parser="dwd_station_list",
        ),
        Spec(
            name="ingest_runs",
            folder="_runs",
            fmt="json",
            table="ops.ingest_runs",
            glob="*.json",
            schema_hints=RUN_HINTS,
            rules=(("source IS NULL OR finished_at_utc IS NULL", "incomplete manifest"),),
        ),
        Spec(
            name="ingest_deadletters",
            folder="_deadletter",
            fmt="json",
            table="ops.ingest_deadletters",
            glob="*.json",
            schema_hints="source STRING, key STRING, slot_utc TIMESTAMP, error STRING",
        ),
    )
}

# Job tasks: one per source system, so a failing source retries alone.
GROUPS: dict[str, tuple[str, ...]] = {
    "openboards": ("openboards_arrivals", "openboards_departures"),
    "claims": ("claims_changes",),
    "history": ("history",),
    "stations": ("stations",),
    "dwd": ("dwd_observations", "dwd_stations"),
    "runs": ("ingest_runs", "ingest_deadletters"),
}
