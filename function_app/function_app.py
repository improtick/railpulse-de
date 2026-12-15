"""Azure Functions entry point (Python v2 model): timers that land raw data.

All logic lives in ``railpulse.ingest`` (unit-tested); this file only wires
schedules, identity and secrets. The deploy step copies ``railpulse`` next to it.
"""

import logging
import os
from datetime import UTC, datetime
from functools import cache

import azure.functions as func
from azure.identity import DefaultAzureCredential
from azure.keyvault.secrets import SecretClient

from railpulse.ingest import jobs
from railpulse.ingest.config import HISTORY_MONTHS_BACK, POLL_EVERY_MIN, STATIONS_CSV_URL
from railpulse.ingest.store import BlobRawStore
from railpulse.sources import dwd
from railpulse.sources.db_openboards import DbOpenBoardsClient, Kind
from railpulse.streaming.producer import EventHubPublisher

app = func.FunctionApp()
log = logging.getLogger("railpulse.function")

# Daily jobs retry with backoff; the 2-minute poll does not (the next slot comes soon).
DAILY_RETRY = {
    "strategy": "exponential_backoff",
    "max_retry_count": "3",
    "minimum_interval": "00:00:30",
    "maximum_interval": "00:15:00",
}


@cache
def _credential() -> DefaultAzureCredential:
    """User-assigned managed identity (AZURE_CLIENT_ID app setting); no keys anywhere."""
    return DefaultAzureCredential()


def _store() -> BlobRawStore:
    return BlobRawStore(os.environ["LAKE_ACCOUNT"], os.environ["RAW_CONTAINER"], _credential())


@cache
def _db_secrets() -> tuple[str, str]:
    """Read the DB API credentials from Key Vault once per instance."""
    vault = SecretClient(os.environ["KEY_VAULT_URI"], _credential())
    client_id = vault.get_secret("db-client-id").value or ""
    api_key = vault.get_secret("db-api-key").value or ""
    return client_id, api_key


@cache
def _publisher() -> EventHubPublisher:
    """One Event Hubs producer per instance, reused across runs (connections are costly)."""
    return EventHubPublisher(os.environ["EVENTHUB_FQDN"], _credential())


@app.timer_trigger(arg_name="timer", schedule="0 */2 * * * *")
def land_openboards(timer: func.TimerRequest) -> None:
    """Every 2 minutes: land arrivals + departures of the 20 hubs, then publish their events."""
    slot = jobs.floor_slot(datetime.now(UTC), POLL_EVERY_MIN)
    client_id, api_key = _db_secrets()
    store = _store()
    boards: list[tuple[Kind, bytes]] = []
    with DbOpenBoardsClient(client_id, api_key) as client:
        jobs.land_openboards(client, store, slot, on_board=lambda k, raw: boards.append((k, raw)))
    jobs.publish_boards(boards, slot, _publisher(), store)


@app.timer_trigger(arg_name="timer", schedule="0 30 5 * * *")
@app.retry(**DAILY_RETRY)
def land_dwd(timer: func.TimerRequest) -> None:
    """Daily 05:30 UTC: DWD 'recent' zips for the station nearest each hub."""
    jobs.land_dwd(_store(), datetime.now(UTC).date(), download=dwd.download)


@app.timer_trigger(arg_name="timer", schedule="0 0 6 * * *")
@app.retry(**DAILY_RETRY)
def land_stations(timer: func.TimerRequest) -> None:
    """Daily 06:00 UTC: the station CSV, landed only when its content changed."""
    jobs.land_stations(_store(), STATIONS_CSV_URL, dwd.download, datetime.now(UTC))


@app.timer_trigger(arg_name="timer", schedule="0 15 6 * * *")
@app.retry(**DAILY_RETRY)
def land_history(timer: func.TimerRequest) -> None:
    """Daily 06:15 UTC: any of the last complete history months not landed yet."""
    months = jobs.history_months(datetime.now(UTC).date(), HISTORY_MONTHS_BACK)
    jobs.land_history(_store(), months)
