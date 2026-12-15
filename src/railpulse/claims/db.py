"""Connection settings for the claims database, read from the environment (.env via make)."""

from __future__ import annotations

import os
from typing import Literal

from psycopg.conninfo import make_conninfo

Role = Literal["owner", "cdc"]


def conninfo(role: Role) -> str:
    """Build a libpq connection string; ``cdc`` is the read-only extract login."""
    user, password = (
        (os.environ.get("CLAIMS_DB_USER", "claims"), os.environ["CLAIMS_DB_PASSWORD"])
        if role == "owner"
        else ("cdc_reader", os.environ["CLAIMS_CDC_PASSWORD"])
    )
    return make_conninfo(
        host=os.environ.get("CLAIMS_DB_HOST", "127.0.0.1"),
        port=os.environ.get("CLAIMS_DB_PORT", "5433"),
        dbname=os.environ.get("CLAIMS_DB_NAME", "claims"),
        user=user,
        password=password,
        application_name=f"railpulse-{role}",
        options="-c TimeZone=UTC",
    )
